import { useLocale } from './Locale';
import { useState } from 'react';
import { Image, Linking, Pressable, Text, View } from 'react-native';
import { approved, verified } from '../services/photos';
import { useColors } from './theme';

export function PlacePhoto({id, name}: {id: number; name: string}) {
  const colors = useColors();
  const {t} = useLocale();
  const [failedId, setFailedId] = useState<number | null>(null);
  const photo = approved[id];
  if (failedId === id || !photo || !verified(id, photo)) {
    return <View accessible accessibilityLabel={name} style={{backgroundColor:colors.pale, height:64,
      justifyContent:'center', alignItems:'center', borderRadius:14}}>
      <Text style={{color:colors.muted, fontSize:28}}>◇</Text>
    </View>;
  }
  return <View>
    <Image source={{uri:photo.image, cache:'force-cache'}} accessibilityLabel={name}
      onError={() => setFailedId(id)} style={{width:'100%', height:210, borderRadius:14}} />
    <Pressable accessibilityRole="link" accessibilityLabel={t("fullPhoto") + " · " + photo.author + " · " + photo.license}
      style={{minHeight:44, justifyContent:'center'}}
      onPress={() => void Linking.openURL(photo.source).catch(() => undefined)}>
      <Text style={{color:colors.green, paddingVertical:10, textDecorationLine:'underline'}}>
        {photo.author} · {photo.license} · Wikimedia Commons
      </Text>
    </Pressable>
  </View>;
}
